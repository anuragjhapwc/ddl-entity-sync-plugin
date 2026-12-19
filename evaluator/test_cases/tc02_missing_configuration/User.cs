using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;

[Table("Customers", Schema = "dbo")]
public class Customer {
    [Key]
    public int CustomerId { get; set; }
    public string CustomerName { get; set; }
}
